package app.forge.phone;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import java.util.concurrent.TimeUnit;

/** Tries again every 15 minutes, the shortest Android allows, for when the PC was off. */
public final class SendJob extends JobService {
    private static final int ID = 1;

    static void schedule(Context context) {
        JobScheduler jobs = context.getSystemService(JobScheduler.class);
        if (jobs.getPendingJob(ID) != null) return;
        jobs.schedule(
                new JobInfo.Builder(ID, new ComponentName(context, SendJob.class))
                        .setPeriodic(TimeUnit.MINUTES.toMillis(15))
                        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                        .setPersisted(true)
                        .build());
    }

    @Override
    public boolean onStartJob(JobParameters parameters) {
        Sender.sendSoon(this, () -> jobFinished(parameters, false));
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters parameters) {
        return true;
    }
}
